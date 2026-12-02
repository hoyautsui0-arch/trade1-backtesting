// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.8.34;

contract ExperimentRegistry {
  struct Record {
    bytes32 dataHash;
    bytes32 codeHash;
    bytes32 paramsHash;
    bytes32 logsHash;
    bytes32 resultsHash;
    address submitter;
    uint256 timestamp;
  }

  mapping(bytes32 experimentId => Record) private records;

  event Registered(
    bytes32 indexed experimentId,
    address indexed submitter,
    bytes32 dataHash,
    bytes32 codeHash,
    bytes32 paramsHash,
    bytes32 logsHash,
    bytes32 resultsHash,
    uint256 timestamp
  );

  error AlreadyRegistered(bytes32 experimentId);

  function register(
    bytes32 experimentId,
    bytes32 dataHash,
    bytes32 codeHash,
    bytes32 paramsHash,
    bytes32 logsHash,
    bytes32 resultsHash
  ) public {
    if (records[experimentId].timestamp != 0) {
      revert AlreadyRegistered(experimentId);
    }

    records[experimentId] = Record({
      dataHash: dataHash,
      codeHash: codeHash,
      paramsHash: paramsHash,
      logsHash: logsHash,
      resultsHash: resultsHash,
      submitter: msg.sender,
      timestamp: block.timestamp
    });

    emit Registered(
      experimentId,
      msg.sender,
      dataHash,
      codeHash,
      paramsHash,
      logsHash,
      resultsHash,
      block.timestamp
    );
  }

  function get(
    bytes32 experimentId
  )
    public
    view
    returns (
      bytes32 dataHash,
      bytes32 codeHash,
      bytes32 paramsHash,
      bytes32 logsHash,
      bytes32 resultsHash,
      address submitter,
      uint256 timestamp
    )
  {
    Record storage rec = records[experimentId];
    return (
      rec.dataHash,
      rec.codeHash,
      rec.paramsHash,
      rec.logsHash,
      rec.resultsHash,
      rec.submitter,
      rec.timestamp
    );
  }
}
